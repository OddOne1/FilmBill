'use client'

import * as React from 'react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { usePermissions } from '@/hooks/use-permissions'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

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
 *  `/catalog` itself opens Equipment or Crew & roles (`catalog/page.tsx`). */
export const CATALOG_TABS: { href: string; label: string; key: MessageKey; kinds: string[] | null }[] = [
  { href: '/catalog/crew', label: 'Crew & roles', key: 'cat.tab.crew', kinds: ['labor'] },
  { href: '/catalog/equipment', label: 'Equipment', key: 'cat.tab.equipment', kinds: ['equipment_rental'] },
  { href: '/catalog/spaces', label: 'Spaces', key: 'cat.tab.spaces', kinds: ['space_rental'] },
  {
    href: '/catalog/other',
    label: 'Other items',
    key: 'cat.tab.other',
    kinds: ['travel', 'per_diem', 'storage', 'product', 'software_license', 'fee', 'other'],
  },
  { href: '/catalog/settings', label: 'Settings', key: 'cat.tab.settings', kinds: null },
]

/** The tab an item of this kind lives on — for the item page's own tabs
 *  row and its back link. */
export function tabForKind(kind: string | null | undefined) {
  return CATALOG_TABS.find((tab) => tab.kinds?.includes(kind ?? '')) ?? CATALOG_TABS[3]
}

export function CatalogTabs({ current }: { current?: string }) {
  const t = useT()
  const pathname = usePathname() ?? ''
  return (
    <nav
      aria-label={t('cat.title')}
      className="mt-5 flex gap-1 overflow-x-auto whitespace-nowrap border-b border-border md:flex-wrap [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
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
                ? 'shrink-0 border-b-2 border-accent px-3 py-2 text-sm font-medium text-text-primary max-md:py-3'
                : 'shrink-0 border-b-2 border-transparent px-3 py-2 text-sm text-text-secondary hover:text-text-primary max-md:py-3'
            }
          >
            {t(tab.key)}
          </Link>
        )
      })}
    </nav>
  )
}

/** Settings' own navigation: a column on the left, not another row of tabs. */
export const SETTINGS_PAGES: { href: string; label: string; key: MessageKey }[] = [
  { href: '/catalog/settings/categories', label: 'Categories', key: 'cat.set.categories' },
  { href: '/catalog/settings/units', label: 'Units', key: 'cat.set.units' },
  { href: '/catalog/settings/rental-factors', label: 'Rental factors', key: 'cat.set.factors' },
  { href: '/catalog/settings/import', label: 'Import / Export', key: 'cat.set.import' },
  { href: '/catalog/settings/calculator', label: 'Try the engine', key: 'cat.set.engine' },
]

export function CatalogSettingsNav() {
  const t = useT()
  const pathname = usePathname() ?? ''
  return (
    <nav aria-label={t('cat.settingsNav')} data-testid="catalog-settings-nav" className="w-44 shrink-0 pt-6 max-md:w-full max-md:pt-3">
      <ul className="space-y-0.5 max-md:flex max-md:gap-2 max-md:space-y-0 max-md:overflow-x-auto max-md:whitespace-nowrap max-md:pb-1">
        {SETTINGS_PAGES.map((page) => {
          const active = pathname.startsWith(page.href)
          return (
            <li key={page.href} className="max-md:shrink-0">
              <Link
                href={page.href}
                aria-current={active ? 'page' : undefined}
                className={
                  active
                    ? 'block rounded-md bg-bg-tertiary px-2 py-1.5 text-sm font-medium text-text-primary max-md:rounded-full max-md:border max-md:border-accent max-md:px-3 max-md:py-2.5'
                    : 'block rounded-md px-2 py-1.5 text-sm text-text-secondary hover:bg-bg-secondary hover:text-text-primary max-md:rounded-full max-md:border max-md:border-border max-md:px-3 max-md:py-2.5'
                }
              >
                {t(page.key)}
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
  const t = useT()
  return (
    <p
      data-testid="catalog-read-only"
      className="mt-4 rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary"
    >
      {t('cat.readOnly')}
    </p>
  )
}

/** The whole screen, when the person cannot even read the catalog.
 *
 *  A sentence rather than a redirect: a redirect makes a permission problem
 *  look like a broken link, and the one role this happens to — the tax
 *  advisor — is an outside party who should be told plainly. */
export function CatalogNoAccess({ title }: { title?: string }) {
  const t = useT()
  return (
    <div className="p-4 md:p-8">
      <h1 className="text-lg font-semibold text-text-primary">{title ?? t('cat.title')}</h1>
      <p className="mt-2 text-sm text-text-secondary">{t('cat.noAccess')}</p>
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
