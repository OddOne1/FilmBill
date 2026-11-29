'use client'

import * as React from 'react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { usePermissions } from '@/hooks/use-permissions'

/**
 * The furniture every catalog screen shares: the sub-navigation, the
 * read-only notice, and the no-access page.
 *
 * One component rather than six copies, because of rule 17c. The rule is
 * "a disabled control must always say why", and the shape it keeps taking
 * is a screen where somebody without `catalog.edit` sees buttons that do
 * nothing and no explanation. Six screens is six chances to forget the
 * sentence; here there is one, and `CatalogReadOnlyNotice` is either
 * rendered or the person can edit.
 */

/** CAT-1: one tab per kind of item, and Settings. Each is its own route;
 *  `/catalog` itself opens Equipment or Crew & labour (`catalog/page.tsx`). */
export const CATALOG_TABS: { href: string; label: string; kinds: string[] | null }[] = [
  { href: '/catalog/crew', label: 'Crew & labour', kinds: ['labor'] },
  { href: '/catalog/equipment', label: 'Equipment', kinds: ['equipment_rental'] },
  { href: '/catalog/spaces', label: 'Spaces', kinds: ['space_rental'] },
  {
    href: '/catalog/other',
    label: 'Other items',
    kinds: ['travel', 'per_diem', 'storage', 'product', 'software_license', 'fee', 'other'],
  },
  { href: '/catalog/settings', label: 'Settings', kinds: null },
]

/** The tab an item of this kind lives on — for the item page's own tabs
 *  row and its back link. */
export function tabForKind(kind: string | null | undefined) {
  return CATALOG_TABS.find((tab) => tab.kinds?.includes(kind ?? '')) ?? CATALOG_TABS[3]
}

export function CatalogTabs({ current }: { current?: string }) {
  const pathname = usePathname() ?? ''
  return (
    <nav
      aria-label="Catalog"
      className="mt-5 flex flex-wrap gap-1 border-b border-border"
    >
      {CATALOG_TABS.map((tab) => {
        const active = current ? current === tab.href : pathname.startsWith(tab.href)
        return (
          <Link
            key={tab.href}
            href={tab.href}
            data-testid={`catalog-tab-${tab.href.split('/')[2]}`}
            aria-current={active ? 'page' : undefined}
            className={
              active
                ? 'border-b-2 border-accent px-3 py-2 text-sm font-medium text-text-primary'
                : 'border-b-2 border-transparent px-3 py-2 text-sm text-text-secondary hover:text-text-primary'
            }
          >
            {tab.label}
          </Link>
        )
      })}
    </nav>
  )
}

/** Settings' own navigation: a column on the left, not another row of tabs. */
export const SETTINGS_PAGES: { href: string; label: string }[] = [
  { href: '/catalog/settings/categories', label: 'Categories' },
  { href: '/catalog/settings/units', label: 'Units' },
  { href: '/catalog/settings/rental-factors', label: 'Rental factors' },
  { href: '/catalog/settings/import', label: 'Import / Export' },
  { href: '/catalog/settings/calculator', label: 'Try the engine' },
]

export function CatalogSettingsNav() {
  const pathname = usePathname() ?? ''
  return (
    <nav aria-label="Catalog settings" data-testid="catalog-settings-nav" className="w-44 shrink-0 pt-6">
      <ul className="space-y-0.5">
        {SETTINGS_PAGES.map((page) => {
          const active = pathname.startsWith(page.href)
          return (
            <li key={page.href}>
              <Link
                href={page.href}
                aria-current={active ? 'page' : undefined}
                className={
                  active
                    ? 'block rounded-md bg-bg-tertiary px-2 py-1.5 text-sm font-medium text-text-primary'
                    : 'block rounded-md px-2 py-1.5 text-sm text-text-secondary hover:bg-bg-secondary hover:text-text-primary'
                }
              >
                {page.label}
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}

/** Why the buttons are not there. Rendered whenever `catalog.edit` is
 *  absent — never a dead button, never a silent screen (17c). */
export function CatalogReadOnlyNotice() {
  return (
    <p
      data-testid="catalog-read-only"
      className="mt-4 rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary"
    >
      You can read the catalog but not change it — adding or editing an
      item, a category, a unit or a factor table needs the catalog edit
      permission. An owner or administrator can grant it under Settings →
      Company → Members.
    </p>
  )
}

/** The whole screen, when the person cannot even read the catalog.
 *
 *  A sentence rather than a redirect: a redirect makes a permission problem
 *  look like a broken link, and the one role this happens to — the tax
 *  advisor — is an outside party who should be told plainly. */
export function CatalogNoAccess({ title = 'Catalog' }: { title?: string }) {
  return (
    <div className="p-8">
      <h1 className="text-lg font-semibold text-text-primary">{title}</h1>
      <p className="mt-2 text-sm text-text-secondary">
        You do not have access to this company&rsquo;s price list. An owner or
        administrator can change that under Settings → Company → Members.
      </p>
    </div>
  )
}

/** `loaded && !can('catalog.view')` in one place, so no screen gets the
 *  condition subtly wrong and renders the refusal while permissions are
 *  still loading. */
export function useCatalogAccess() {
  const { can, loaded } = usePermissions()
  return {
    loaded,
    canView: can('catalog.view'),
    canEdit: can('catalog.edit'),
    refused: loaded && !can('catalog.view'),
  }
}
