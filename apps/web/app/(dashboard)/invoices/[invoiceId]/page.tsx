'use client'

import { useParams } from 'next/navigation'
import { InvoiceDetailScreen } from '@/components/invoices/invoice-detail'

export default function InvoicePage() {
  const params = useParams<{ invoiceId: string }>()
  return <InvoiceDetailScreen kind="invoice" documentId={params.invoiceId} />
}
