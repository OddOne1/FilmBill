'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'

/**
 * UI-2: whether this company names items in German too
 * (`item_name_languages = "en+de"`), read from `GET /company`, which every
 * member may read.
 *
 * Presentation only: it decides whether the German name field says
 * "required" or "optional". The server enforces the rule on every save, so
 * while this is still loading — or if it failed — the field says
 * "optional" and nothing is blocked (rule 17c: an unknown value never
 * blocks a submission).
 */
export function useItemNameLanguages() {
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  const [setting, setSetting] = React.useState<string | null>(null)
  React.useEffect(() => {
    let live = true
    api
      .get<{ item_name_languages?: string }>('/company')
      .then((company) => {
        if (live) setSetting(company?.item_name_languages ?? 'en')
      })
      .catch(() => {
        if (live) setSetting(null)
      })
    return () => {
      live = false
    }
  }, [activeCompanyId])
  return { germanRequired: setting === 'en+de', setting }
}
