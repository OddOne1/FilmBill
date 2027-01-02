'use client'

/** Small pieces the vault screens share: names, icons, the expiry chip. */

import * as React from 'react'
import { File as FileIcon, FileImage, FileText, Folder, FolderLock } from 'lucide-react'
import { cn } from '@/lib/utils'
import { useIntlLocale, useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { useVaultGet, type KindList, type PathItem, type VaultFile, type VaultFolder, type VaultKind } from './vault-api'

const TEMPLATE_KEYS = ['permits', 'contracts', 'insurance', 'quotes_received', 'images'] as const

/** The folder's name as the screen shows it: the project template's folders are translated, a renamed one keeps its own name. */
export function folderName(t: TranslateFn, folder: Pick<VaultFolder | PathItem, 'name' | 'template_key' | 'kind'>): string {
  if (folder.template_key && (TEMPLATE_KEYS as readonly string[]).includes(folder.template_key)) {
    return t(`vault.tpl.${folder.template_key}` as MessageKey)
  }
  if (folder.kind === 'company_root') return t('vault.companyRoot')
  return folder.name
}

/** What a document holds after its kind was deleted (the API's `UNTAGGED`). */
export const NO_KIND = 'untagged'

export const KIND_KEYS = [
  'permit',
  'contract',
  'insurance',
  'location_agreement',
  'release',
  'risk_assessment',
  'quote_received',
  'photo',
  'reference',
  'other',
] as const

/** A standard kind's name is translated; a company's own kind carries its own name. */
export function kindName(t: TranslateFn, kind: Pick<VaultKind, 'key' | 'name'>): string {
  if (kind.name) return kind.name
  if (kind.key === NO_KIND) return t('vault.kind.untagged')
  return (KIND_KEYS as readonly string[]).includes(kind.key) ? t(`vault.kind.${kind.key}` as MessageKey) : kind.key
}

/**
 * The company's kinds (active ones, for choosing) and a function that names
 * any kind key, also one that was put away. A key nobody knows (the list has
 * not arrived yet) reads as its translated standard name, never as the raw key.
 */
export function useKinds(): { kinds: VaultKind[]; label: (key: string) => string; loaded: boolean } {
  const t = useT()
  const all = useVaultGet<KindList>('/vault/kinds?all=true')
  const rows = all.data?.kinds ?? []
  const label = (key: string) => {
    const row = rows.find((k) => k.key === key)
    return row ? kindName(t, row) : kindName(t, { key, name: null })
  }
  return { kinds: rows.filter((k) => k.is_active), label, loaded: !!all.data }
}

/** The kind a file starts with, from the folder it is dropped into. */
export function kindForFolder(templateKey: string | null | undefined): string {
  switch (templateKey) {
    case 'permits':
      return 'permit'
    case 'contracts':
      return 'contract'
    case 'insurance':
      return 'insurance'
    case 'quotes_received':
      return 'quote_received'
    case 'images':
      return 'photo'
    default:
      return 'other'
  }
}

export function FolderGlyph({ restricted, className }: { restricted: boolean; className?: string }) {
  const Icon = restricted ? FolderLock : Folder
  return <Icon className={cn('h-5 w-5 shrink-0 text-accent', className)} aria-hidden />
}

export function FileGlyph({ file, className }: { file: Pick<VaultFile, 'content_type'>; className?: string }) {
  const Icon = file.content_type.startsWith('image/') ? FileImage : file.content_type === 'application/pdf' ? FileText : FileIcon
  return <Icon className={cn('h-5 w-5 shrink-0 text-text-tertiary', className)} aria-hidden />
}

export function formatDay(day: string, locale: string): string {
  const [y, m, d] = day.split('-').map(Number)
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(new Date(y, (m ?? 1) - 1, d ?? 1))
}

/** "Expires 3 Mar 2027", red when it has, amber within 30 days. Nothing for a file without an expiry. */
export function ExpiryChip({ file }: { file: Pick<VaultFile, 'expiry_state' | 'expires_on'> }) {
  const t = useT()
  const intl = useIntlLocale()
  if (!file.expires_on || file.expiry_state === 'none') return null
  const day = formatDay(file.expires_on, intl)
  const expired = file.expiry_state === 'expired'
  const soon = file.expiry_state === 'soon'
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium',
        expired && 'bg-status-error/15 text-status-error',
        soon && 'bg-status-warning/15 text-status-warning',
        !expired && !soon && 'bg-bg-tertiary text-text-secondary',
      )}
    >
      {expired ? t('vault.expiry.expired', { date: day }) : t('vault.expiry.until', { date: day })}
    </span>
  )
}

/** "Runs out before the last shoot day (3 Mar 2027)": amber, from the day the document is stored. */
export function ShootChip({ file }: { file: Pick<VaultFile, 'ends_before_shoot'> }) {
  const t = useT()
  const intl = useIntlLocale()
  if (!file.ends_before_shoot) return null
  return (
    <span className="inline-flex items-center rounded-full bg-status-warning/15 px-2 py-0.5 text-xs font-medium text-status-warning">
      {t('vault.beforeShoot', { date: formatDay(file.ends_before_shoot, intl) })}
    </span>
  )
}
