'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { ArrowLeft } from 'lucide-react'
import { usePermissions } from '@/hooks/use-permissions'
import { CallSheetEditor } from '@/components/callsheet/call-sheet-editor'

/**
 * One call sheet (C1). Without `callsheets.view` the page says so and shows
 * nothing — the API answers 404 for every call sheet route anyway.
 */
export default function CallSheetPage() {
  const params = useParams<{ id: string; sheetId: string }>()
  const { can, loaded } = usePermissions()
  return (
    <div className="p-4 md:p-8">
      <Link href={`/projects/${params.id}`} className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary">
        <ArrowLeft className="h-3 w-3" /> Project
      </Link>
      {loaded && !can('callsheets.view') ? (
        <p className="mt-4 text-sm text-text-secondary">
          Call sheets are crew information: seeing them needs the call sheet permission (owner, admin or producer).
        </p>
      ) : (
        <CallSheetEditor sheetId={params.sheetId} />
      )}
    </div>
  )
}
