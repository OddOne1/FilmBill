/** The document vault (V1): the API calls and their types. */

import useSWR from 'swr'
import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import type { components } from '@/types/api.gen'

type S = components['schemas']

export type VaultFolder = S['FolderOut']
export type FolderList = S['FolderList']
export type FolderDetail = S['FolderDetail']
export type PathItem = S['PathItem']
export type VaultFile = S['FileOut']
export type FileDetail = S['FileDetail']
export type FileVersion = S['FileVersionOut']
export type UploadResult = S['UploadOut']
export type AccessEntry = S['AccessEntryOut']
export type People = S['PeopleOut']
export type VaultKind = S['KindOut']
export type KindList = S['KindList']

export interface UploadFields {
  kind?: string
  name?: string
  notes?: string
  tags?: string
  validFrom?: string
  expiresOn?: string
  note?: string
  /** The contact the document concerns. */
  partyId?: string
}

function form(file: File, fields: UploadFields): FormData {
  const body = new FormData()
  body.append('file', file)
  if (fields.kind) body.append('kind', fields.kind)
  if (fields.name) body.append('name', fields.name)
  if (fields.notes) body.append('notes', fields.notes)
  if (fields.tags) body.append('tags', fields.tags)
  if (fields.validFrom) body.append('valid_from', fields.validFrom)
  if (fields.expiresOn) body.append('expires_on', fields.expiresOn)
  if (fields.note) body.append('note', fields.note)
  if (fields.partyId) body.append('party_id', fields.partyId)
  return body
}

export const vaultApi = {
  openCompany: () => api.post<FolderList>('/vault/open', {}),
  openProject: (projectId: string) => api.post<FolderList>(`/projects/${projectId}/vault/open`, {}),
  folder: (id: string) => api.get<FolderDetail>(`/vault/folders/${id}`),
  createFolder: (parentId: string, name: string) => api.post<VaultFolder>('/vault/folders', { parent_id: parentId, name }),
  renameFolder: (id: string, name: string) => api.patch<VaultFolder>(`/vault/folders/${id}`, { name }),
  archiveFolder: (id: string) => api.delete<void>(`/vault/folders/${id}`),
  setAccess: (id: string, body: S['AccessPut']) => api.put<FolderDetail>(`/vault/folders/${id}/access`, body),
  people: () => api.get<People>('/vault/people'),
  kinds: (all = false) => api.get<KindList>(`/vault/kinds${all ? '?all=true' : ''}`),
  createKind: (body: S['KindCreate']) => api.post<VaultKind>('/vault/kinds', body),
  updateKind: (id: string, body: S['KindUpdate']) => api.patch<VaultKind>(`/vault/kinds/${id}`, body),
  /** `confirmInUse`: the person was told how many documents lose the kind and said yes. The documents are never deleted. */
  deleteKind: (id: string, confirmInUse = false) => api.delete<void>(`/vault/kinds/${id}${confirmInUse ? '?confirm_in_use=true' : ''}`),
  upload: (folderId: string, file: File, fields: UploadFields = {}) =>
    api.upload<UploadResult>(`/vault/folders/${folderId}/files`, form(file, fields)),
  addVersion: (fileId: string, file: File, fields: UploadFields = {}) =>
    api.upload<FileDetail>(`/vault/files/${fileId}/versions`, form(file, fields)),
  file: (id: string) => api.get<FileDetail>(`/vault/files/${id}`),
  updateFile: (id: string, body: S['FileUpdate']) => api.patch<FileDetail>(`/vault/files/${id}`, body),
  updateVersion: (id: string, versionNo: number, body: S['VersionUpdate']) =>
    api.patch<FileDetail>(`/vault/files/${id}/versions/${versionNo}`, body),
  link: (id: string, opts: { version?: number; download?: boolean } = {}) => {
    const params = new URLSearchParams()
    if (opts.version) params.set('version', String(opts.version))
    if (opts.download) params.set('download', 'true')
    const query = params.toString()
    return api.get<S['LinkOut']>(`/vault/files/${id}/link${query ? `?${query}` : ''}`)
  },
  /** `confirmAttached`: the person was told that notes carry the document and said yes. */
  trashFile: (id: string, confirmAttached = false) => api.delete<void>(`/vault/files/${id}${confirmAttached ? '?confirm_attached=true' : ''}`),
  restoreFile: (id: string) => api.post<FileDetail>(`/vault/files/${id}/restore`, {}),
}

/** The list the screen starts from: a project's folders, or all of the company's. */
export function foldersKey(projectId?: string): string {
  return projectId ? `/projects/${projectId}/vault` : '/vault/folders'
}

export function searchKey(opts: { q: string; projectId?: string; kind: string; expiring: boolean }): string {
  const params = new URLSearchParams()
  if (opts.q.trim()) params.set('q', opts.q.trim())
  if (opts.projectId) params.set('project_id', opts.projectId)
  if (opts.kind) params.set('kind', opts.kind)
  if (opts.expiring) params.set('expiring', 'true')
  return `/vault/search?${params.toString()}`
}

/** `1.2 MB`, `340 KB`: for a file row, not for accounting. */
export function formatBytes(bytes: number, locale: string): string {
  const fmt = (n: number) => new Intl.NumberFormat(locale, { maximumFractionDigits: n < 10 ? 1 : 0 }).format(n)
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${fmt(bytes / 1024)} KB`
  return `${fmt(bytes / (1024 * 1024))} MB`
}

/**
 * A GET that is cached per company: the key carries the active company, so a
 * company switch can never show the other company's folders for a moment.
 */
export function useVaultGet<T>(path: string | null, fetchLink?: () => Promise<T>) {
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  return useSWR<T>(path ? ['vault', companyId, path] : null, fetchLink ?? (() => api.get<T>(path as string)), {
    revalidateOnFocus: false,
  })
}
