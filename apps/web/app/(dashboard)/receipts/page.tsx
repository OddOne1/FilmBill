'use client'

import { FinanceTabs } from '@/components/finance/finance-tabs'
import { ReceiptsList } from '@/components/receipts/receipts-list'
import { useT } from '@/components/shared/i18n-provider'
import { usePermissions } from '@/hooks/use-permissions'

/** Finance → Receipts (RC1): every receipt the person may see. */
export default function ReceiptsPage() {
  const t = useT()
  const { can, loaded } = usePermissions()
  return (
    <div className="max-w-4xl space-y-4 p-4 md:p-8">
      <FinanceTabs current="receipts" />
      <div>
        <h1 className="text-lg font-semibold text-text-primary">{t('receipts.title')}</h1>
        {can('costs.capture') && <p className="text-sm text-text-secondary">{t('receipts.intro')}</p>}
      </div>
      {!loaded ? null : can('receipts.view') ? <ReceiptsList /> : <p className="text-sm text-text-secondary">{t('receipts.noAccess')}</p>}
    </div>
  )
}
