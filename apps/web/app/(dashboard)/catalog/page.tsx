'use client'

import * as React from 'react'
import { useRouter } from 'next/navigation'
import { Loader2 } from 'lucide-react'
import { api } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import type { ItemPage } from '@/types'
import { CatalogNoAccess, useCatalogAccess } from './catalog-chrome'

/** Where an old `/catalog?kind=…` link lands: the tab that kind lives on. */
const TAB_OF_KIND: Record<string, string> = {
  labor: '/catalog/crew',
  equipment_rental: '/catalog/equipment',
  space_rental: '/catalog/spaces',
}

/**
 * `/catalog` itself (CAT-1): it opens **Equipment** when the company has at
 * least one equipment item (retired ones count), otherwise **Crew &
 * labour**. One question to the API, `GET /catalog/items?kind=equipment_rental
 * &include_inactive=true&limit=1`; when it fails, Equipment.
 */
export default function CatalogIndex() {
  const t = useT()
  const router = useRouter()
  const { loaded, refused } = useCatalogAccess()

  React.useEffect(() => {
    if (!loaded || refused) return
    const kind = new URLSearchParams(window.location.search).get('kind')
    if (kind) {
      router.replace(TAB_OF_KIND[kind] ?? `/catalog/other?kind=${encodeURIComponent(kind)}`)
      return
    }
    let gone = false
    api
      .get<ItemPage>('/catalog/items?kind=equipment_rental&include_inactive=true&limit=1')
      .then((page) => {
        if (!gone) router.replace(page.total > 0 ? '/catalog/equipment' : '/catalog/crew')
      })
      .catch(() => {
        if (!gone) router.replace('/catalog/equipment')
      })
    return () => {
      gone = true
    }
  }, [loaded, refused, router])

  if (refused) return <CatalogNoAccess />
  return (
    <div data-testid="catalog-index" className="flex items-center gap-2 p-4 md:p-8 text-sm text-text-secondary">
      <Loader2 className="h-4 w-4 animate-spin" /> {t('cat.opening')}
    </div>
  )
}
