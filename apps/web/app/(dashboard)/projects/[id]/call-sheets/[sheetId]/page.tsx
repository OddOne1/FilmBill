'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { ArrowLeft } from 'lucide-react'
import { usePermissions } from '@/hooks/use-permissions'
import { CallSheetEditor } from '@/components/callsheet/call-sheet-editor'
import { useT } from '@/components/shared/i18n-provider'

/**
 * One call sheet (C1). Without `callsheets.view` the page says so and shows
 * nothing — the API answers 404 for every call sheet route anyway.
 *
 * The editor mounts only once the company is known: on a reload its requests
 * would otherwise go out without it and fail.
 */
export default function CallSheetPage() {
  const params = useParams<{ id: string; sheetId: string }>()
  const { can, loaded } = usePermissions()
  const t = useT()
  return (
    <div className="p-4 md:p-8">
      <Link href={`/projects/${params.id}`} className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary">
        <ArrowLeft className="h-3 w-3" /> {t('cs.e.back')}
      </Link>
      {!loaded ? (
        <p className="mt-4 text-sm text-text-secondary">{t('cs.e.loading')}</p>
      ) : !can('callsheets.view') ? (
        <p className="mt-4 text-sm text-text-secondary">{t('cs.e.noView')}</p>
      ) : (
        <CallSheetEditor sheetId={params.sheetId} />
      )}
    </div>
  )
}
