'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Download, Eye, Trash2, Upload, X } from 'lucide-react'
import { ApiError } from '@/lib/api'
import { resolveApiMediaUrl } from '@/lib/utils'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { Button } from '@/components/ui/button'
import { PageEmail } from '@/components/shared/page-email'
import { usePermissions } from '@/hooks/use-permissions'
import { ContactField } from './contact-field'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import {
  formatBytes,
  useVaultGet,
  vaultApi,
  type FileDetail,
  type People,
  type VaultFolder,
} from './vault-api'
import { ExpiryChip, folderName, formatDay, ShootChip, useKinds } from './vault-bits'

interface Props {
  fileId: string | null
  onClose: () => void
  /** Every folder the person may open, for "Move to". */
  folders: VaultFolder[]
  /** Called after anything changed, so the list behind the sheet reloads. */
  onChanged: () => void
}

/** Show a link in the page. A window is opened first: Safari blocks one opened after an await. */
async function openLink(get: () => Promise<{ url: string }>): Promise<void> {
  const popup = typeof window !== 'undefined' ? window.open('', '_blank') : null
  try {
    // The API answers with an address on its own origin ("/files/object/…"): the web page is somewhere else.
    const url = resolveApiMediaUrl((await get()).url) as string
    if (popup) popup.location.href = url
    else window.location.assign(url)
  } catch (e) {
    popup?.close()
    throw e
  }
}

/** The stored file itself, for the send window to show or to download. A download of a restricted document is logged. */
async function fetchStored(fileId: string, download: boolean): Promise<Blob> {
  const { url } = await vaultApi.link(fileId, download ? { download: true } : {})
  const response = await fetch(resolveApiMediaUrl(url) as string)
  if (!response.ok) throw new Error(String(response.status))
  return response.blob()
}

/**
 * One document: a look at it, its versions, and what can be changed. Every
 * control that cannot be used says why (the person may view but not edit).
 */
export function FileSheet({ fileId, onClose, folders, onChanged }: Props) {
  const t = useT()
  const intl = useIntlLocale()
  const { data: file, error: loadError, mutate: reload } = useVaultGet<FileDetail>(fileId ? `/vault/files/${fileId}` : null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [confirmDelete, setConfirmDelete] = React.useState(false)
  const [name, setName] = React.useState('')
  const [notes, setNotes] = React.useState('')
  const [tags, setTags] = React.useState('')
  const [expires, setExpires] = React.useState('')
  const [validFrom, setValidFrom] = React.useState('')
  const [versionNote, setVersionNote] = React.useState('')
  const fileInput = React.useRef<HTMLInputElement>(null)

  // The API lists versions newest first: the current one is the first.
  const current = file?.versions?.length ? file.versions[0] : undefined
  const { kinds, label: kindOf } = useKinds()
  const role = useCompanyStore((s) => s.companies.find((c) => c.id === s.activeCompanyId)?.role ?? null)
  const isManager = role === 'owner' || role === 'admin'
  const { can } = usePermissions()
  const people = useVaultGet<People>(fileId && isManager ? '/vault/people' : null)
  React.useEffect(() => {
    if (!file) return
    setName(file.name)
    setNotes(file.notes ?? '')
    setTags((file.tags ?? []).join(', '))
    setExpires(file.expires_on ?? '')
    setValidFrom(file.valid_from ?? '')
    setVersionNote(current?.note ?? '')
    setError(null)
    // only when another file or another version arrives
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [file?.id, file?.version_no, file?.updated_at])

  // A picture is shown in the sheet itself: one link, five minutes, asked for when the sheet opens.
  const preview = useVaultGet<{ url: string }>(
    file && file.previewable && file.content_type.startsWith('image/') ? `/vault/files/${file.id}/link?version=${file.version_no}` : null,
  )

  async function run(action: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('vault.error.generic'))
    } finally {
      setBusy(false)
    }
  }

  const canEdit = !!file?.can_edit
  const dirty =
    !!file &&
    (name !== file.name ||
      notes !== (file.notes ?? '') ||
      tags !== (file.tags ?? []).join(', ') ||
      expires !== (file.expires_on ?? '') ||
      validFrom !== (file.valid_from ?? '') ||
      versionNote !== (current?.note ?? ''))

  function save() {
    if (!file || !current) return
    void run(async () => {
      let next = file
      const body: Record<string, unknown> = {}
      if (name !== file.name) body.name = name
      if (notes !== (file.notes ?? '')) body.notes = notes
      if (tags !== (file.tags ?? []).join(', ')) body.tags = tags.split(',').map((x) => x.trim()).filter(Boolean)
      if (Object.keys(body).length) next = await vaultApi.updateFile(file.id, body)
      if (expires !== (file.expires_on ?? '') || validFrom !== (file.valid_from ?? '') || versionNote !== (current.note ?? '')) {
        next = await vaultApi.updateVersion(file.id, current.version_no, {
          expires_on: expires || null,
          valid_from: validFrom || null,
          note: versionNote || null,
        })
      }
      await reload(next, { revalidate: false })
      onChanged()
    })
  }

  function setContact(party: { id: string } | null) {
    if (!file) return
    void run(async () => {
      await reload(await vaultApi.updateFile(file.id, { party_id: party?.id ?? null }), { revalidate: false })
      onChanged()
    })
  }

  function setKind(kind: string) {
    if (!file) return
    void run(async () => {
      await reload(await vaultApi.updateFile(file.id, { kind }), { revalidate: false })
      onChanged()
    })
  }

  function setNoLongerNeeded(value: boolean) {
    if (!file) return
    void run(async () => {
      await reload(await vaultApi.updateFile(file.id, { no_longer_needed: value }), { revalidate: false })
      onChanged()
    })
  }

  function setOwner(userId: string) {
    if (!file) return
    void run(async () => {
      await reload(await vaultApi.updateFile(file.id, { owner_user_id: userId || null }), { revalidate: false })
      onChanged()
    })
  }

  function move(folderId: string) {
    if (!file || !folderId || folderId === file.folder_id) return
    void run(async () => {
      await reload(await vaultApi.updateFile(file.id, { folder_id: folderId }), { revalidate: false })
      onChanged()
    })
  }

  function newVersion(picked: File | undefined) {
    if (!file || !picked) return
    void run(async () => {
      await reload(await vaultApi.addVersion(file.id, picked, {}), { revalidate: false })
      onChanged()
    })
  }

  async function remove() {
    if (!file) return
    await vaultApi.trashFile(file.id, (file.attached_notes ?? 0) > 0)
    onChanged()
    onClose()
  }

  const targets = folders.filter((f) => f.level !== 'view')

  return (
    <Dialog.Root open={fileId !== null} onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed left-1/2 top-1/2 z-50 max-h-[92vh] w-full max-w-xl -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-border bg-bg-secondary p-5 shadow-xl"
        >
          <div className="mb-3 flex items-start justify-between gap-3">
            <Dialog.Title className="min-w-0 break-words text-lg font-semibold text-text-primary">{file?.name ?? t('vault.loading')}</Dialog.Title>
            <Dialog.Close className="rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('vault.close')}>
              <X className="h-5 w-5" />
            </Dialog.Close>
          </div>

          {loadError && <p role="alert" className="text-sm text-status-error">{t('vault.error.fileGone')}</p>}

          {file && current && (
            <div className="space-y-4">
              {preview.data?.url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={resolveApiMediaUrl(preview.data.url) ?? undefined} data-document alt={file.name} className="max-h-72 w-full rounded-lg border border-border object-contain" />
              )}

              <div className="flex flex-wrap items-center gap-2 text-sm text-text-secondary">
                <span>{kindOf(file.kind)}</span>
                <span aria-hidden>·</span>
                <span>{formatBytes(file.size_bytes, intl)}</span>
                <span aria-hidden>·</span>
                <span>{t('vault.versionNo', { n: file.version_no })}</span>
                <ExpiryChip file={file} />
                <ShootChip file={file} />
                {(file.attached_notes ?? 0) > 0 && <span>{t('vault.attachedNotes', { n: file.attached_notes ?? 0 })}</span>}
              </div>

              <div className="flex flex-wrap gap-2">
                {file.previewable && (
                  <Button variant="secondary" disabled={busy} onClick={() => void run(() => openLink(() => vaultApi.link(file.id)))}>
                    <Eye className="h-4 w-4" aria-hidden /> {t('vault.open')}
                  </Button>
                )}
                {file.can_download && (
                  <Button variant="secondary" disabled={busy} onClick={() => void run(() => openLink(() => vaultApi.link(file.id, { download: true })))}>
                    <Download className="h-4 w-4" aria-hidden /> {t('vault.download')}
                  </Button>
                )}
                {canEdit && (
                  <PageEmail
                    id={file.id}
                    noun="document"
                    base={`/vault/files/${file.id}`}
                    fetchFile={() => fetchStored(file.id, true)}
                    viewFile={() => (file.previewable ? fetchStored(file.id, false) : Promise.reject(new Error('no preview')))}
                    description={t('vault.send.description')}
                    emails={file.emails ?? []}
                    canSend
                    onChanged={async () => {
                      await reload()
                    }}
                  />
                )}
                {!file.previewable && (
                  <span className="self-center text-xs text-text-tertiary">{file.can_download ? t('vault.noPreview') : t('vault.noPreviewNoDownload')}</span>
                )}
              </div>

              {!canEdit && (
                <p className="rounded-lg bg-bg-tertiary p-3 text-sm text-text-secondary">
                  {file.can_download ? t('vault.fileViewOnly') : t('vault.fileViewOnlyNoDownload')}
                </p>
              )}

              <fieldset disabled={!canEdit || busy} className="space-y-3 disabled:opacity-80">
                <label className="block text-sm text-text-secondary">
                  {t('vault.field.name')}
                  <input value={name} onChange={(e) => setName(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-3 text-sm text-text-primary" />
                </label>
                <label className="block text-sm text-text-secondary">
                  {t('vault.field.kind')}
                  <select value={file.kind} onChange={(e) => setKind(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary">
                    {!kinds.some((k) => k.key === file.kind) && <option value={file.kind}>{kindOf(file.kind)}</option>}
                    {kinds.map((k) => (
                      <option key={k.key} value={k.key}>
                        {kindOf(k.key)}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block text-sm text-text-secondary">
                    {t('vault.field.validFrom')}
                    <input type="date" value={validFrom} onChange={(e) => setValidFrom(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary" />
                  </label>
                  <label className="block text-sm text-text-secondary">
                    {t('vault.field.expiresOn')}
                    <input type="date" value={expires} onChange={(e) => setExpires(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary" />
                  </label>
                </div>
                <label className="block text-sm text-text-secondary">
                  {t('vault.field.tags')}
                  <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder={t('vault.field.tagsHint')} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-3 text-sm text-text-primary" />
                </label>
                <label className="block text-sm text-text-secondary">
                  {t('vault.field.notes')}
                  <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} className="mt-1 w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm text-text-primary" />
                </label>
                <label className="block text-sm text-text-secondary">
                  {t('vault.field.versionNote')}
                  <input value={versionNote} onChange={(e) => setVersionNote(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-3 text-sm text-text-primary" />
                </label>
                {kinds.find((k) => k.key === file.kind)?.has_expiry && !file.expires_on && !file.no_longer_needed && (
                  <p className="text-sm text-text-secondary">{t('vault.expiryAsk')}</p>
                )}
                <label className="flex min-h-[44px] items-center gap-3 text-sm text-text-primary">
                  <input type="checkbox" checked={file.no_longer_needed} onChange={(e) => setNoLongerNeeded(e.target.checked)} className="h-5 w-5" />
                  <span>
                    {t('vault.noLongerNeeded')}
                    <span className="block text-xs text-text-tertiary">{t('vault.noLongerNeededHint')}</span>
                  </span>
                </label>
                {file.owner_name && !isManager && (
                  <p className="text-sm text-text-secondary">
                    {t('vault.toldWhenItRunsOut')}: <span className="text-text-primary">{file.owner_name}</span>
                  </p>
                )}
                {isManager && (
                  <label className="block text-sm text-text-secondary">
                    {t('vault.toldWhenItRunsOut')}
                    <select
                      value={file.owner_user_id ?? ''}
                      onChange={(e) => setOwner(e.target.value)}
                      disabled={people.isLoading}
                      className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
                    >
                      <option value="">{t('vault.nobody')}</option>
                      {(people.data?.people ?? []).map((p) => (
                        <option key={p.user_id} value={p.user_id}>
                          {p.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {canEdit && can('parties.view') ? (
                  <div className="text-sm text-text-secondary">
                    {t('vault.field.contact')}
                    <ContactField
                      value={file.party_id && file.party_name ? { id: file.party_id, name: file.party_name } : null}
                      onChange={setContact}
                    />
                  </div>
                ) : (
                  file.party_name && (
                    <p className="text-sm text-text-secondary">
                      {t('vault.field.contact')}: <span className="text-text-primary">{file.party_name}</span>
                    </p>
                  )
                )}
                <label className="block text-sm text-text-secondary">
                  {t('vault.moveTo')}
                  <select value="" onChange={(e) => move(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary">
                    <option value="">{t('vault.moveChoose')}</option>
                    {targets
                      .filter((f) => f.id !== file.folder_id)
                      .map((f) => (
                        <option key={f.id} value={f.id}>
                          {folderName(t, f)}
                        </option>
                      ))}
                  </select>
                </label>
              </fieldset>

              {error && <p role="alert" className="text-sm text-status-error">{error}</p>}

              <div className="flex flex-wrap items-center gap-2">
                <Button onClick={save} disabled={!canEdit || !dirty} loading={busy}>
                  {t('vault.save')}
                </Button>
                {canEdit && !dirty && <span className="text-xs text-text-tertiary">{t('vault.nothingToSave')}</span>}
                <input
                  ref={fileInput}
                  type="file"
                  className="hidden"
                  data-testid="vault-version-input"
                  onChange={(e) => {
                    newVersion(e.target.files?.[0])
                    e.target.value = ''
                  }}
                />
                <Button variant="secondary" disabled={!canEdit || busy} onClick={() => fileInput.current?.click()} title={canEdit ? undefined : t('vault.fileViewOnly')}>
                  <Upload className="h-4 w-4" aria-hidden /> {t('vault.newVersion')}
                </Button>
                <Button variant="ghost" disabled={!canEdit || busy} onClick={() => setConfirmDelete(true)} title={canEdit ? undefined : t('vault.fileViewOnly')}>
                  <Trash2 className="h-4 w-4" aria-hidden /> {t('vault.delete')}
                </Button>
              </div>

              <section aria-labelledby="vault-versions">
                <h3 id="vault-versions" className="mb-2 text-sm font-semibold text-text-primary">{t('vault.versions')}</h3>
                <ul className="divide-y divide-border rounded-lg border border-border">
                  {file.versions.map((v) => (
                    <li key={v.version_no} className="flex items-center gap-3 p-3 text-sm">
                      <div className="min-w-0 flex-1">
                        <p className="text-text-primary">
                          {t('vault.versionNo', { n: v.version_no })} · {formatBytes(v.size_bytes, intl)}
                        </p>
                        <p className="truncate text-xs text-text-tertiary">
                          {formatDay(v.uploaded_at.slice(0, 10), intl)}
                          {v.uploaded_by ? ` · ${v.uploaded_by}` : ''}
                          {v.note ? ` · ${v.note}` : ''}
                        </p>
                      </div>
                      {file.can_download ? (
                        <button
                          type="button"
                          className="rounded p-2 text-text-secondary hover:bg-bg-hover"
                          aria-label={t('vault.downloadVersion', { n: v.version_no })}
                          onClick={() => void run(() => openLink(() => vaultApi.link(file.id, { version: v.version_no, download: true })))}
                        >
                          <Download className="h-4 w-4" />
                        </button>
                      ) : v.previewable ? (
                        <button
                          type="button"
                          className="rounded p-2 text-text-secondary hover:bg-bg-hover"
                          aria-label={t('vault.openVersion', { n: v.version_no })}
                          onClick={() => void run(() => openLink(() => vaultApi.link(file.id, { version: v.version_no })))}
                        >
                          <Eye className="h-4 w-4" />
                        </button>
                      ) : (
                        <span className="text-xs text-text-tertiary">{t('vault.versionNoPreview')}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          )}
        </Dialog.Content>
      </Dialog.Portal>
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t('vault.deleteTitle')}
        description={(file?.attached_notes ?? 0) > 0 ? t('vault.deleteAttachedText', { n: file?.attached_notes ?? 0 }) : t('vault.deleteText')}
        confirmLabel={t('vault.delete')}
        cancelLabel={t('vault.cancel')}
        variant="danger"
        onConfirm={remove}
      />
    </Dialog.Root>
  )
}
