'use client'

import Link from 'next/link'
import { ReceiptCapture } from '@/components/receipts/receipt-capture'
import { useT } from '@/components/shared/i18n-provider'
import { usePermissions } from '@/hooks/use-permissions'

/** The phone capture page: photograph a receipt and send it. */
export default function NewReceiptPage() {
  const t = useT()
  const { can, loaded } = usePermissions()
  return (
    <div className="space-y-4 p-4 md:p-8">
      <div className="mx-auto max-w-md">
        <Link href="/receipts" className="text-sm text-accent hover:underline">{t('receipts.back')}</Link>
        <h1 className="mt-1 text-lg font-semibold text-text-primary">{t('receipts.add')}</h1>
      </div>
      {!loaded ? null : can('costs.capture') ? <ReceiptCapture /> : <p className="text-sm text-text-secondary">{t('receipts.noAccess')}</p>}
    </div>
  )
}
