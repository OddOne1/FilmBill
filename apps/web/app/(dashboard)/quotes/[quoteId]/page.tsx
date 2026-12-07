'use client'

import { useParams } from 'next/navigation'
import { QuoteDetailScreen } from '@/components/quotes/quote-detail'

export default function QuotePage() {
  const params = useParams<{ quoteId: string }>()
  return <QuoteDetailScreen quoteId={params.quoteId} />
}
