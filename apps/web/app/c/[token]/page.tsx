import type { Metadata } from 'next'
import { CrewConfirmPage } from '@/components/crew-confirm/crew-confirm-page'
import { isLang } from '@/lib/crew-confirm/copy'

// The address is the credential: keep it out of search indexes and out of the
// Referer header of anything the page links to (the map, the calendar file).
export const metadata: Metadata = {
  title: 'FilmBill',
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
}

export default function CrewConfirm({
  params,
  searchParams,
}: {
  params: { token: string }
  searchParams: { lang?: string }
}) {
  const lang = isLang(searchParams.lang) ? searchParams.lang : undefined
  return <CrewConfirmPage token={params.token} initialLang={lang} />
}
