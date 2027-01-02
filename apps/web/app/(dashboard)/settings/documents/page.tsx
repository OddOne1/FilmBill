'use client'

import { useT } from '@/components/shared/i18n-provider'
import { CompanySection } from '@/components/settings/company-section'
import { KindsSettings } from '@/components/vault/kinds-settings'
import { ScannerStatus } from '@/components/vault/scanner-status'

/**
 * Settings → Documents (V2): what kinds of document the company keeps and when
 * a document that runs out is reminded about. Owner and admin
 * (`vault.manage`); the API enforces it as well.
 */
export default function DocumentsSettingsPage() {
  const t = useT()
  return (
    <CompanySection title={t('settings.nav.documents')} description={t('vault.kinds.desc')} permission="vault.manage">
      <p className="mb-6 text-sm text-text-secondary">{t('vault.kinds.intro')}</p>
      <ScannerStatus />
      <KindsSettings />
    </CompanySection>
  )
}
