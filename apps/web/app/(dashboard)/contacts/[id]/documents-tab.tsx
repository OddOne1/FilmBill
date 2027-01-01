'use client'

import * as React from 'react'
import Link from 'next/link'
import { ApiError } from '@/lib/api'
import { resolveApiMediaUrl } from '@/lib/utils'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { Button } from '@/components/ui/button'
import { FileSheet } from '@/components/vault/file-sheet'
import {
  formatBytes,
  useVaultGet,
  vaultApi,
  type FolderList,
  type VaultFile,
  type VaultFolder,
} from '@/components/vault/vault-api'
import { ExpiryChip, FileGlyph, folderName, kindForFolder, NO_KIND, useKinds } from '@/components/vault/vault-bits'

/**
 * Contacts → a contact → Documents (vault V3): the stored documents that
 * concern this contact (a quote they sent, a contract, an insurance), and only
 * the ones this person may open. A document is stored once, in a folder; the
 * contact is a field on it, so nothing is copied here.
 */

const ROW = 'flex min-h-[44px] w-full items-center gap-3 rounded-lg border border-border bg-bg-secondary px-3 py-2 text-left hover:bg-bg-hover'

export function DocumentsTab({ partyId }: { partyId: string }) {
  const t = useT()
  const intl = useIntlLocale()
  const { label: kindOf } = useKinds()
  const list = useVaultGet<{ files: VaultFile[] }>(`/vault/search?party_id=${partyId}`)
  const folders = useVaultGet<FolderList>('/vault/folders')
  const [openId, setOpenId] = React.useState<string | null>(null)
  const [adding, setAdding] = React.useState(false)

  const all = folders.data?.folders ?? []
  const writable = all.filter((f) => f.level === 'edit' || f.level === 'manage')
  const files = list.data?.files ?? []

  return (
    <section className="space-y-3" aria-label={t('cd.tab.documents')}>
      <div className="flex flex-wrap items-center gap-2">
        {writable.length > 0 && (
          <Button variant="secondary" onClick={() => setAdding((v) => !v)} aria-expanded={adding}>
            {t('vault.contact.add')}
          </Button>
        )}
        <Link href="/documents" className="text-sm text-text-secondary underline underline-offset-2 hover:text-text-primary">
          {t('vault.contact.openAll')}
        </Link>
      </div>

      {adding && (
        <AddDocument
          partyId={partyId}
          folders={writable}
          all={all}
          onSaved={async () => {
            setAdding(false)
            await list.mutate()
          }}
        />
      )}
      {adding === false && writable.length === 0 && folders.data && files.length === 0 && (
        <p className="text-xs text-text-tertiary">{t('vault.contact.noFolder')}</p>
      )}

      {list.error && (
        <p role="alert" className="text-sm text-status-error">
          {t('vault.contact.loadFailed')}
        </p>
      )}
      {list.data && files.length === 0 && !list.error && <p className="text-sm text-text-secondary">{t('vault.contact.empty')}</p>}

      <ul className="space-y-2">
        {files.map((file) => (
          <li key={file.id}>
            <button type="button" className={ROW} onClick={() => setOpenId(file.id)}>
              {file.thumb_url ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={resolveApiMediaUrl(file.thumb_url) ?? undefined} alt="" loading="lazy" className="h-10 w-10 shrink-0 rounded object-cover" />
              ) : (
                <FileGlyph file={file} />
              )}
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-text-primary">{file.name}</span>
                <span className="block truncate text-xs text-text-tertiary">
                  {kindOf(file.kind)} · {formatBytes(file.size_bytes, intl)}
                  {file.folder_name ? ` · ${file.folder_name}` : ''}
                </span>
              </span>
              <ExpiryChip file={file} />
            </button>
          </li>
        ))}
      </ul>

      <FileSheet
        fileId={openId}
        onClose={() => setOpenId(null)}
        folders={all}
        onChanged={() => {
          void list.mutate()
        }}
      />
    </section>
  )
}

/** "Project name › Permits": the folders of every project are called alike, so a folder is named by where it is. */
function pathLabel(t: ReturnType<typeof useT>, folder: VaultFolder, all: VaultFolder[]): string {
  const byId = new Map(all.map((f) => [f.id, f]))
  const names: string[] = []
  for (let f: VaultFolder | undefined = folder, guard = 0; f && guard < 12; f = f.parent_id ? byId.get(f.parent_id) : undefined, guard++) {
    names.unshift(folderName(t, f))
  }
  return names.join(' › ')
}

function AddDocument({
  partyId,
  folders,
  all,
  onSaved,
}: {
  partyId: string
  folders: VaultFolder[]
  all: VaultFolder[]
  onSaved: () => Promise<void> | void
}) {
  const t = useT()
  const { kinds, label: kindOf, loaded } = useKinds()
  const [folderId, setFolderId] = React.useState(folders[0]?.id ?? '')
  const [kind, setKind] = React.useState('')
  const [file, setFile] = React.useState<File | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const chosen = folders.find((f) => f.id === folderId)
  // The folder's own kind first (a Contracts folder suggests Contract); the person may change it.
  const wanted = kind || kindForFolder(chosen?.template_key)
  const suggested = !loaded || kinds.some((k) => k.key === wanted) ? wanted : NO_KIND

  async function save() {
    if (!file) return setError(t('vault.contact.noFile'))
    setBusy(true)
    setError(null)
    try {
      await vaultApi.upload(folderId, file, { kind: suggested, partyId })
      await onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('vault.error.generic'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-3 rounded-lg border border-border bg-bg-secondary p-3">
      <label className="block text-sm text-text-secondary">
        {t('vault.contact.folder')}
        <select value={folderId} onChange={(e) => setFolderId(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary">
          {folders.map((f) => (
            <option key={f.id} value={f.id}>
              {pathLabel(t, f, all)}
            </option>
          ))}
        </select>
      </label>
      <label className="block text-sm text-text-secondary">
        {t('vault.field.kind')}
        <select value={suggested} onChange={(e) => setKind(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary">
          {kinds.map((k) => (
            <option key={k.key} value={k.key}>
              {kindOf(k.key)}
            </option>
          ))}
          <option value={NO_KIND}>{t('vault.kind.untagged')}</option>
        </select>
      </label>
      <label className="block text-sm text-text-secondary">
        {t('vault.contact.file')}
        <input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="mt-1 block w-full text-sm text-text-primary" />
      </label>
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      <Button onClick={() => void save()} disabled={busy}>
        {t('vault.contact.save')}
      </Button>
    </div>
  )
}
