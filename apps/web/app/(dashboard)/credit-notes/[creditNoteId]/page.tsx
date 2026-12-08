'use client'

import { useParams } from 'next/navigation'
import { InvoiceDetailScreen } from '@/components/invoices/invoice-detail'

export default function CreditNotePage() {
  const params = useParams<{ creditNoteId: string }>()
  return <InvoiceDetailScreen kind="credit_note" documentId={params.creditNoteId} />
}
