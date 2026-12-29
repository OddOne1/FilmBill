'use client'

import { useT } from '@/components/shared/i18n-provider'
import { usePermissions } from '@/hooks/use-permissions'
import { KindsSettings } from '@/components/vault/kinds-settings'
import { ScannerStatus } from '@/components/vault/scanner-status'

/**
 * Settings → Documents (V2): what kinds of document the company keeps and when
 * a document that runs out is reminded about. Owner and admin
 * (`vault.manage`); the API enforces it as well.
 */
export default function DocumentsSettingsPage() {
  const t = useT()
  const { can, loaded } = usePermissions()
  if (loaded && !can('vault.manage')) {
    return <p className="text-sm text-text-secondary">{t('vault.kinds.ownerOnly')}</p>
  }
  return (
    <div>
      <h1 className="mb-4 text-2xl font-semibold text-text-primary">{t('settings.nav.documents')}</h1>
      <ScannerStatus />
      <KindsSettings />
    </div>
  )
}
