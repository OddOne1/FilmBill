'use client'

import * as React from 'react'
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
  return (
    <div className="max-w-6xl px-8 pt-8">
      <h1 className="text-lg font-semibold text-text-primary">Catalog</h1>
      <CatalogTabs current="/catalog/settings" />
      <div className="flex gap-8">
        <CatalogSettingsNav />
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </div>
  )
}
