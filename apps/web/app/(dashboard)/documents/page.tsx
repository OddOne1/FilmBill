'use client'

import { useT } from '@/components/shared/i18n-provider'
import { VaultBrowser } from '@/components/vault/vault-browser'

/**
 * Documents (the vault, V1): the company's own folder and every project's
 * folders, as far as the person may open them. The page only draws what
 * `GET /vault/folders` sends; a folder that is not sent does not exist for
 * this person.
 */
export default function DocumentsPage() {
  const t = useT()
  return (
    <div className="p-4 md:p-8">
      <h1 className="mb-4 text-2xl font-semibold text-text-primary">{t('vault.title')}</h1>
      <VaultBrowser />
    </div>
  )
}
