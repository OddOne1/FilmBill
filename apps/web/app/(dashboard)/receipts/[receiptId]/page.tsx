'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { ReceiptDetail } from '@/components/receipts/receipt-detail'
import { useT } from '@/components/shared/i18n-provider'

export default function ReceiptPage() {
  const t = useT()
  const params = useParams<{ receiptId: string }>()
  return (
    <div className="max-w-5xl space-y-4 p-4 md:p-8">
      <Link href="/receipts" className="text-sm text-accent hover:underline">{t('receipts.back')}</Link>
      <ReceiptDetail receiptId={params.receiptId} />
    </div>
  )
}
