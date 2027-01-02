'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Camera, ChevronRight, FilePlus, FolderPlus, Image as ImageIcon, LayoutGrid, List, Lock, Pencil, Search, Trash2, Undo2, X } from 'lucide-react'
import { ApiError } from '@/lib/api'
import { cn, resolveApiMediaUrl } from '@/lib/utils'
import { useUrlParam } from '@/lib/use-url-state'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { useToast } from '@/components/shared/toast'
import { Button } from '@/components/ui/button'
import { EmptyState } from '@/components/shared/empty-state'
import { AccessDialog } from './access-dialog'
import { FileSheet } from './file-sheet'
import {
  foldersKey,
  formatBytes,
  searchKey,
  vaultApi,
  type FolderDetail,
  type FolderList,
  type VaultFile,
  type VaultFolder,
  useVaultGet,
} from './vault-api'
import { ExpiryChip, FileGlyph, FolderGlyph, ShootChip, folderName, kindForFolder, NO_KIND, useKinds } from './vault-bits'

interface Props {
  /** Set for a project's Files tab; left out for the company-wide Documents page. */
  projectId?: string
}

const ROW = 'flex min-h-[44px] w-full items-center gap-3 rounded-lg border border-border bg-bg-secondary px-3 py-2 text-left hover:bg-bg-hover'

function FileRow({ file, grid, onOpen }: { file: VaultFile; grid: boolean; onOpen: () => void }) {
  const intl = useIntlLocale()
  const { label: kindOf } = useKinds()
  if (grid) {
    return (
      <button type="button" onClick={onOpen} className="group flex flex-col overflow-hidden rounded-lg border border-border bg-bg-secondary text-left hover:bg-bg-hover" aria-label={file.name}>
        <div className="flex aspect-square items-center justify-center bg-bg-tertiary">
          {file.thumb_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={resolveApiMediaUrl(file.thumb_url) ?? undefined} alt="" loading="lazy" className="h-full w-full object-cover" />
          ) : (
            <FileGlyph file={file} className="h-8 w-8" />
          )}
        </div>
        <div className="p-2">
          <p className="truncate text-sm text-text-primary">{file.name}</p>
          <ExpiryChip file={file} />
          <ShootChip file={file} />
        </div>
      </button>
    )
  }
  return (
    <button type="button" onClick={onOpen} className={ROW}>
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
      <span className="flex flex-col items-end gap-1">
        <ExpiryChip file={file} />
        <ShootChip file={file} />
      </span>
    </button>
  )
}

/**
 * Documents (the vault, V1): folders, files, versions and who may open what.
 *
 * Phone first: single column, 44 px rows, one Add menu that offers the camera
 * and the photo library. The screen draws what the API allows and asks it for
 * nothing it should hide; a folder the person may not open is not in any list.
 */
export function VaultBrowser({ projectId }: Props) {
  const t = useT()
  const { toast } = useToast()
  const [folderParam, setFolderParam] = useUrlParam<string>('folder', '')
  const [query, setQuery] = React.useState('')
  const [kind, setKind] = React.useState('')
  const [expiring, setExpiring] = React.useState(false)
  const [showTrash, setShowTrash] = React.useState(false)
  const [gridChoice, setGridChoice] = React.useState<boolean | null>(null)
  // The open document is in the address (`?file=`), so a notification can link straight to it.
  const [fileParam, setFileParam] = useUrlParam<string>('file', '')
  const fileId = fileParam || null
  const setFileId = (id: string | null) => setFileParam(id ?? '')
  const { kinds, label: kindOf, loaded } = useKinds()
  const [accessOpen, setAccessOpen] = React.useState(false)
  const [newFolderOpen, setNewFolderOpen] = React.useState(false)
  const [renameOpen, setRenameOpen] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [uploading, setUploading] = React.useState<string | null>(null)

  const list = useVaultGet<FolderList>(foldersKey(projectId))
  const folders = React.useMemo(() => list.data?.folders ?? [], [list.data])
  const byId = React.useMemo(() => new Map(folders.map((f) => [f.id, f])), [folders])
  const projectRoot = projectId ? folders.find((f) => f.kind === 'project_root') : undefined
  const topLevel = projectRoot ? [projectRoot] : folders.filter((f) => f.entry_point)

  // The folder on screen: the one in the address, else a project's root, else the list of top folders.
  const currentId = byId.has(folderParam) ? folderParam : projectRoot?.id ?? ''
  const detail = useVaultGet<FolderDetail>(currentId ? `/vault/folders/${currentId}` : null)
  const here = detail.data
  const searching = query.trim() !== '' || kind !== '' || expiring
  const search = useVaultGet<{ files: VaultFile[] }>(searching ? searchKey({ q: query, projectId, kind, expiring }) : null)
  const trash = useVaultGet<{ files: VaultFile[] }>(showTrash ? '/vault/trash' : null)

  const canSetUp = !!list.data?.can_set_up
  const needsSetup = !!list.data?.needs_setup && (projectId ? !projectRoot : topLevel.length === 0 || !folders.some((f) => f.kind === 'company_root'))
  const isImages = here?.folder.template_key === 'images'
  const grid = gridChoice ?? isImages
  const suggestedKind = kindForFolder(here?.folder.template_key)
  // A kind the company deleted is not suggested: the document is filed without a kind (the server does the same).
  const kindsForUpload = !loaded || kinds.some((k) => k.key === suggestedKind) ? suggestedKind : NO_KIND

  const reloadAll = React.useCallback(async () => {
    await Promise.all([list.mutate(), detail.mutate(), search.mutate(), trash.mutate()])
  }, [list, detail, search, trash])

  async function guarded(action: () => Promise<unknown>) {
    setBusy(true)
    try {
      await action()
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : t('vault.error.generic'), 'error')
    } finally {
      setBusy(false)
    }
  }

  function setUp() {
    void guarded(async () => {
      const next = projectId ? await vaultApi.openProject(projectId) : await vaultApi.openCompany()
      await list.mutate(next, { revalidate: false })
    })
  }

  async function upload(files: FileList | null) {
    if (!files || files.length === 0 || !here) return
    const picked = Array.from(files)
    let warnings = 0
    let lastId: string | null = null
    for (let i = 0; i < picked.length; i++) {
      setUploading(t('vault.uploading', { done: i + 1, total: picked.length }))
      try {
        const result = await vaultApi.upload(here.folder.id, picked[i], { kind: kindsForUpload })
        lastId = result.file.id
        warnings += result.duplicates.length
      } catch (e) {
        toast(`${picked[i].name}: ${e instanceof ApiError ? e.detail : t('vault.error.generic')}`, 'error')
      }
    }
    setUploading(null)
    await reloadAll()
    if (warnings > 0) toast(t('vault.duplicateWarning', { count: warnings }), 'warning')
    // One new permit or insurance paper: open it, because its expiry date is what it is for.
    if (picked.length === 1 && lastId && ['permits', 'insurance', 'contracts'].includes(here.folder.template_key ?? '')) setFileId(lastId)
  }

  const hint = !here ? null : here.can_edit ? null : t('vault.folderViewOnly')
  const crumbs = here ? (projectRoot ? here.path.slice(here.path.findIndex((p) => p.id === projectRoot.id)) : here.path) : []

  const files = searching ? search.data?.files : showTrash ? trash.data?.files : here?.files

  return (
    <div className="space-y-4">
      {/* Search and filters */}
      <div className="flex flex-wrap items-center gap-2">
        <label className="relative min-w-0 flex-1 basis-56">
          <span className="sr-only">{t('vault.search')}</span>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-text-tertiary" aria-hidden />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('vault.search')}
            className="h-10 w-full rounded-md border border-border bg-bg-secondary pl-9 pr-3 text-sm text-text-primary"
          />
        </label>
        <select aria-label={t('vault.field.kind')} value={kind} onChange={(e) => setKind(e.target.value)} className="h-10 rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary">
          <option value="">{t('vault.allKinds')}</option>
          {kinds.map((k) => (
            <option key={k.key} value={k.key}>
              {kindOf(k.key)}
            </option>
          ))}
          <option value={NO_KIND}>{t('vault.kind.untagged')}</option>
        </select>
        <button
          type="button"
          aria-pressed={expiring}
          onClick={() => setExpiring((v) => !v)}
          className={cn('h-10 rounded-md border px-3 text-sm', expiring ? 'border-accent bg-accent-muted text-text-primary' : 'border-border text-text-secondary')}
        >
          {t('vault.expiringFilter')}
        </button>
      </div>

      {list.error && <p role="alert" className="text-sm text-status-error">{t('vault.error.load')}</p>}

      {needsSetup && (
        <EmptyState
          icon={FolderPlus}
          title={projectId ? t('vault.setup.projectTitle') : t('vault.setup.companyTitle')}
          description={canSetUp ? t('vault.setup.text') : t('vault.setup.ask')}
          action={canSetUp ? { label: t('vault.setup.button'), onClick: setUp } : undefined}
        />
      )}

      {!needsSetup && !list.isLoading && !projectId && topLevel.length === 0 && (
        <EmptyState icon={Lock} title={t('vault.nothingShared')} description={t('vault.nothingSharedText')} />
      )}

      {/* Breadcrumb */}
      {here && !searching && !showTrash && (
        <nav aria-label={t('vault.breadcrumb')} className="flex flex-wrap items-center gap-1 text-sm">
          {!projectId && (
            <>
              <button type="button" className="rounded px-1 py-2 text-accent hover:underline" onClick={() => setFolderParam('')}>
                {t('vault.title')}
              </button>
              <ChevronRight className="h-4 w-4 text-text-tertiary" aria-hidden />
            </>
          )}
          {crumbs.map((p, i) => {
            const last = i === crumbs.length - 1
            const label = folderName(t, p)
            return (
              <React.Fragment key={p.id}>
                {last ? (
                  <span className="px-1 py-2 font-medium text-text-primary" aria-current="page">{label}</span>
                ) : p.openable ? (
                  <button type="button" className="rounded px-1 py-2 text-accent hover:underline" onClick={() => setFolderParam(p.id)}>
                    {label}
                  </button>
                ) : (
                  <span className="px-1 py-2 text-text-tertiary">{label}</span>
                )}
                {!last && <ChevronRight className="h-4 w-4 text-text-tertiary" aria-hidden />}
              </React.Fragment>
            )
          })}
        </nav>
      )}

      {/* Actions for this folder */}
      {here && !searching && !showTrash && (
        <div className="flex flex-wrap items-center gap-2">
          <AddMenu disabled={!here.can_edit || busy || uploading !== null} reason={hint} onFiles={upload} />
          <Button variant="secondary" disabled={!here.can_edit || busy} onClick={() => setNewFolderOpen(true)} title={hint ?? undefined}>
            <FolderPlus className="h-4 w-4" aria-hidden /> {t('vault.newFolder')}
          </Button>
          {here.can_manage && (
            <Button variant="secondary" onClick={() => setAccessOpen(true)}>
              <Lock className="h-4 w-4" aria-hidden /> {t('vault.access.button')}
            </Button>
          )}
          {here.can_edit && here.folder.kind === 'folder' && (
            <Button variant="ghost" onClick={() => setRenameOpen(true)}>
              <Pencil className="h-4 w-4" aria-hidden /> {t('vault.rename')}
            </Button>
          )}
          <span className="flex-1" />
          <button type="button" aria-pressed={grid} aria-label={grid ? t('vault.viewList') : t('vault.viewGrid')} onClick={() => setGridChoice(!grid)} className="rounded p-2 text-text-secondary hover:bg-bg-hover">
            {grid ? <List className="h-5 w-5" /> : <LayoutGrid className="h-5 w-5" />}
          </button>
          {here.folder.restricted && (
            <span className="inline-flex items-center gap-1 text-xs text-text-secondary">
              <Lock className="h-3.5 w-3.5" aria-hidden /> {t('vault.access.audience', { count: here.audience })}
            </span>
          )}
        </div>
      )}
      {hint && !searching && !showTrash && <p className="text-sm text-text-secondary">{hint}</p>}
      {uploading && <p role="status" className="text-sm text-text-secondary">{uploading}</p>}

      {/* Top-level list when no folder is open (company page) */}
      {!here && !searching && !showTrash && topLevel.length > 0 && (
        <ul className="space-y-2">
          {topLevel.map((f) => (
            <li key={f.id}>
              <FolderRow folder={f} onOpen={() => setFolderParam(f.id)} />
            </li>
          ))}
        </ul>
      )}

      {/* Subfolders */}
      {here && !searching && !showTrash && here.children.length > 0 && (
        <ul className="space-y-2">
          {here.children.map((f) => (
            <li key={f.id}>
              <FolderRow folder={f} onOpen={() => setFolderParam(f.id)} />
            </li>
          ))}
        </ul>
      )}

      {/* Files */}
      {showTrash && <h3 className="text-sm font-semibold text-text-primary">{t('vault.trash')}</h3>}
      {searching && <h3 className="text-sm font-semibold text-text-primary">{t('vault.results')}</h3>}
      {files && files.length > 0 && !showTrash && (
        <ul className={cn(grid ? 'grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4' : 'space-y-2')}>
          {files.map((f) => (
            <li key={f.id}>
              <FileRow file={f} grid={grid && !searching} onOpen={() => setFileId(f.id)} />
            </li>
          ))}
        </ul>
      )}
      {showTrash && files && (
        <ul className="space-y-2">
          {files.map((f) => (
            <li key={f.id} className={ROW}>
              <FileGlyph file={f} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm text-text-primary">{f.name}</span>
                <span className="block truncate text-xs text-text-tertiary">{f.folder_name}</span>
              </span>
              <Button size="sm" variant="secondary" onClick={() => void guarded(async () => { await vaultApi.restoreFile(f.id); await reloadAll() })}>
                <Undo2 className="h-4 w-4" aria-hidden /> {t('vault.restore')}
              </Button>
            </li>
          ))}
          {files.length === 0 && <li className="text-sm text-text-tertiary">{t('vault.trashEmpty')}</li>}
        </ul>
      )}
      {searching && files && files.length === 0 && <p className="text-sm text-text-tertiary">{t('vault.noResults')}</p>}
      {here && !searching && !showTrash && here.files.length === 0 && here.children.length === 0 && (
        <EmptyState icon={isImages ? ImageIcon : FilePlus} title={t('vault.empty')} description={here.can_edit ? t('vault.emptyText') : undefined} />
      )}

      {list.data && (list.data.can_set_up || folders.some((f) => f.level === 'manage')) && !searching && (
        <div>
          <Button variant="ghost" size="sm" onClick={() => setShowTrash((v) => !v)} aria-pressed={showTrash}>
            <Trash2 className="h-4 w-4" aria-hidden /> {showTrash ? t('vault.trashHide') : t('vault.trashShow')}
          </Button>
        </div>
      )}

      <FileSheet fileId={fileId} onClose={() => setFileId(null)} folders={folders} onChanged={() => void reloadAll()} />
      {here && (
        <AccessDialog
          open={accessOpen}
          onOpenChange={setAccessOpen}
          detail={here}
          onSaved={(next) => {
            void detail.mutate(next, { revalidate: false })
            void list.mutate()
          }}
        />
      )}
      <NameDialog
        open={newFolderOpen}
        onOpenChange={setNewFolderOpen}
        title={t('vault.newFolder')}
        initial=""
        confirmLabel={t('vault.create')}
        onSubmit={async (name) => {
          if (!here) return
          const created = await vaultApi.createFolder(here.folder.id, name)
          await reloadAll()
          setFolderParam(created.id)
        }}
      />
      <NameDialog
        open={renameOpen}
        onOpenChange={setRenameOpen}
        title={t('vault.rename')}
        initial={here ? folderName(t, here.folder) : ''}
        confirmLabel={t('vault.save')}
        onSubmit={async (name) => {
          if (!here) return
          await vaultApi.renameFolder(here.folder.id, name)
          await reloadAll()
        }}
      />
    </div>
  )
}

function FolderRow({ folder, onOpen }: { folder: VaultFolder; onOpen: () => void }) {
  const t = useT()
  return (
    <button type="button" onClick={onOpen} className={ROW}>
      <FolderGlyph restricted={folder.restricted} />
      <span className="min-w-0 flex-1 truncate text-sm font-medium text-text-primary">{folderName(t, folder)}</span>
      {folder.expired_count > 0 && (
        <span className="rounded-full bg-status-error/15 px-2 py-0.5 text-xs font-medium text-status-error">{t('vault.expiredCount', { count: folder.expired_count })}</span>
      )}
      {folder.soon_count > 0 && (
        <span className="rounded-full bg-status-warning/15 px-2 py-0.5 text-xs font-medium text-status-warning">{t('vault.soonCount', { count: folder.soon_count })}</span>
      )}
      <span className="text-xs text-text-tertiary">{folder.file_count}</span>
      <ChevronRight className="h-4 w-4 text-text-tertiary" aria-hidden />
    </button>
  )
}

/** Add: a file, a photo from the library, or (on a phone) a new picture from the camera. */
function AddMenu({ disabled, reason, onFiles }: { disabled: boolean; reason: string | null; onFiles: (files: FileList | null) => void }) {
  const t = useT()
  const fileRef = React.useRef<HTMLInputElement>(null)
  const photoRef = React.useRef<HTMLInputElement>(null)
  const cameraRef = React.useRef<HTMLInputElement>(null)
  const handler = (e: React.ChangeEvent<HTMLInputElement>) => {
    onFiles(e.target.files)
    e.target.value = ''
  }
  return (
    <>
      <input ref={fileRef} type="file" multiple className="hidden" data-testid="vault-file-input" onChange={handler} />
      <input ref={photoRef} type="file" accept="image/*" multiple className="hidden" data-testid="vault-photo-input" onChange={handler} />
      <input ref={cameraRef} type="file" accept="image/*" capture="environment" className="hidden" data-testid="vault-camera-input" onChange={handler} />
      <Button disabled={disabled} title={reason ?? undefined} onClick={() => fileRef.current?.click()}>
        <FilePlus className="h-4 w-4" aria-hidden /> {t('vault.addFile')}
      </Button>
      <Button variant="secondary" disabled={disabled} title={reason ?? undefined} onClick={() => photoRef.current?.click()}>
        <ImageIcon className="h-4 w-4" aria-hidden /> {t('vault.addPhoto')}
      </Button>
      <Button variant="secondary" className="md:hidden" disabled={disabled} title={reason ?? undefined} onClick={() => cameraRef.current?.click()}>
        <Camera className="h-4 w-4" aria-hidden /> {t('vault.takePhoto')}
      </Button>
    </>
  )
}

function NameDialog({
  open,
  onOpenChange,
  title,
  initial,
  confirmLabel,
  onSubmit,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  initial: string
  confirmLabel: string
  onSubmit: (name: string) => Promise<void>
}) {
  const t = useT()
  const [name, setName] = React.useState(initial)
  const [error, setError] = React.useState<string | null>(null)
  const [saving, setSaving] = React.useState(false)
  React.useEffect(() => {
    if (open) {
      setName(initial)
      setError(null)
    }
  }, [open, initial])
  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(null)
    try {
      await onSubmit(name.trim())
      onOpenChange(false)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('vault.error.generic'))
    } finally {
      setSaving(false)
    }
  }
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content aria-describedby={undefined} className="fixed left-1/2 top-1/2 z-50 w-full max-w-sm -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-6 shadow-xl">
          <div className="mb-3 flex items-center justify-between">
            <Dialog.Title className="text-lg font-semibold text-text-primary">{title}</Dialog.Title>
            <Dialog.Close className="rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('vault.close')}>
              <X className="h-5 w-5" />
            </Dialog.Close>
          </div>
          <form onSubmit={submit} className="space-y-3">
            <label className="block text-sm text-text-secondary">
              {t('vault.field.name')}
              <input autoFocus value={name} onChange={(e) => setName(e.target.value)} className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-3 text-sm text-text-primary" />
            </label>
            {error && <p role="alert" className="text-sm text-status-error">{error}</p>}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
                {t('vault.cancel')}
              </Button>
              <Button type="submit" loading={saving} disabled={name.trim() === ''}>
                {confirmLabel}
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

