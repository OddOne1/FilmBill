'use client'

import * as React from 'react'
import { useT } from '@/components/shared/i18n-provider'
import { CatalogSettingsNav, CatalogTabs } from '../catalog-chrome'

/**
 * Catalog → Settings (CAT-1): categories, units, rental factors, import and
 * export, and the engine, under one tab with a column of their own on the
 * left. The pages themselves are the ones that were tabs of their own before
 * and behave exactly as they did; their old addresses redirect here
 * (next.config.js). Every control in them needs `catalog.edit`, and each
 * page shows the read-only sentence when it is missing.
 */
export default function CatalogSettingsLayout({ children }: { children: React.ReactNode }) {
  const t = useT()
  return (
    <div className="max-w-6xl px-4 pt-6 md:px-8 md:pt-8">
      <h1 className="text-lg font-semibold text-text-primary">{t('cat.title')}</h1>
      <CatalogTabs current="/catalog/settings" />
      <div className="flex gap-8 max-md:flex-col max-md:gap-2">
        <CatalogSettingsNav />
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </div>
  )
}
