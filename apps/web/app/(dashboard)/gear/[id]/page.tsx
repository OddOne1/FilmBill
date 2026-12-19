'use client'

import * as React from 'react'
import { useParams, useRouter } from 'next/navigation'
import { Loader2 } from 'lucide-react'
import { api } from '@/lib/api'
import type { ItemForDevice } from '@/types'
import DashboardNotFound from '../../not-found'

/**
 * An old `/gear/{device id}` bookmark (CAT-1). A device is now the
 * ownership of one equipment item, so the link opens that item's page in the
 * Catalog. Not a static redirect in next.config.js because the item has to
 * be looked up; an id the API does not know (or another company's) is the
 * normal not-found page, never a loop back to a list.
 */
export default function OldGearLink() {
  const params = useParams<{ id: string }>()
  const router = useRouter()
  const [missing, setMissing] = React.useState(false)

  React.useEffect(() => {
    const id = params?.id
    if (!id) return
    let gone = false
    api
      .get<ItemForDevice>(`/catalog/items/by-device/${id}`)
      .then((found) => {
        if (!gone) router.replace(`/catalog/${found.item_id}`)
      })
      .catch(() => {
        // 404 for an unknown or another company's device, and for a role
        // without the gear permission: the same page either way.
        if (!gone) setMissing(true)
      })
    return () => {
      gone = true
    }
  }, [params?.id, router])

  if (missing) return <DashboardNotFound />
  return (
    <div data-testid="gear-redirect" className="flex items-center gap-2 p-4 md:p-8 text-sm text-text-secondary">
      <Loader2 className="h-4 w-4 animate-spin" /> Opening the item in the Catalog…
    </div>
  )
}
