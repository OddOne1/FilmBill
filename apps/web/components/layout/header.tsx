'use client'

import * as React from 'react'
import { usePathname } from 'next/navigation'
import { Menu, Search, ChevronRight, Eye, EyeOff } from 'lucide-react'
import Link from 'next/link'
import { useBreadcrumbStore } from '@/stores/breadcrumb-store'
import { usePermissions } from '@/hooks/use-permissions'
import { financePageAt, financePagesFor } from '@/lib/finance-pages'
import { CompanySwitcher } from './company-switcher'
import { NotificationBell } from './notification-popover'
import { UserMenu } from './user-menu'
import { useHideAmounts, useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

interface HeaderProps {
  onSearchOpen: () => void
  /** Phone only: opens the navigation drawer. */
  onMenuOpen?: () => void
}

/** The route segments that have a name of their own, as catalogue keys. A
 *  segment not listed here falls back to its capitalised address. */
const LABEL_KEYS: Record<string, MessageKey> = {
  notifications: 'crumb.notifications',
  'crew-profile': 'crumb.crewProfile',
  schedule: 'crumb.schedule',
  settings: 'crumb.settings',
  new: 'crumb.new',
  projects: 'crumb.projects',
  quotes: 'crumb.quotes',
  invoices: 'crumb.invoices',
  receipts: 'crumb.receipts',
  finance: 'crumb.finance',
  planner: 'crumb.planner',
  'credit-notes': 'crumb.creditNotes',
  catalog: 'crumb.catalog',
  contacts: 'crumb.contacts',
  archive: 'crumb.archive',
  profile: 'crumb.profile',
  appearance: 'crumb.appearance',
  branding: 'crumb.branding',
  design: 'crumb.design',
  calendars: 'settings.nav.calendars',
  documents: 'settings.nav.documents',
  admin: 'crumb.admin',
  company: 'crumb.company',
  accounting: 'crumb.accounting',
  tax: 'crumb.tax',
  'bank-accounts': 'crumb.bankAccounts',
  'number-series': 'crumb.numberSeries',
  'document-texts': 'crumb.documentTexts',
  members: 'crumb.members',
  'audit-log': 'crumb.auditLog',
  calendar: 'crumb.calendar',
  'call-sheets': 'crumb.callSheets',
  budgets: 'crumb.budgets',
  equipment: 'crumb.equipment',
  import: 'crumb.import',
  units: 'crumb.units',
  categories: 'crumb.categories',
  'rental-factors': 'crumb.rentalFactors',
  calculator: 'crumb.calculator',
}

/** Looks like a UUID (8-4-4-4-12 hex) */
function isUuid(s: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(s)
}

/**
 * Route path segments that are structural only and should not appear in the
 * breadcrumb — a route prefix that carries no meaning for the reader.
 */
const SKIP_SEGMENTS = new Set<string>(['my'])

function buildBreadcrumbs(
  pathname: string,
  dynamicLabels: Record<string, string>,
  t: TranslateFn,
): { label: string; href: string }[] {
  const segments = pathname.split('/').filter(Boolean)
  const crumbs: { label: string; href: string }[] = []

  let path = ''
  for (const segment of segments) {
    path += `/${segment}`
    // Skip structural route segments
    if (SKIP_SEGMENTS.has(segment)) continue
    // Skip UUID segments that don't have a label registered
    if (isUuid(segment) && !dynamicLabels[segment]) continue
    const label =
      dynamicLabels[segment] ??
      (LABEL_KEYS[segment] ? t(LABEL_KEYS[segment]) : undefined) ??
      segment.charAt(0).toUpperCase() + segment.slice(1).replace(/-/g, ' ')
    crumbs.push({ label, href: path })
  }

  return crumbs
}

export function Header({ onSearchOpen, onMenuOpen }: HeaderProps) {
  const t = useT()
  const [hideAmounts, setHideAmounts] = useHideAmounts()
  const pathname = usePathname()
  const { labels, extraCrumbs } = useBreadcrumbStore()
  const { can, loaded } = usePermissions()
  const urlCrumbs = buildBreadcrumbs(pathname, labels, t)
  // Quotes and Invoices kept their addresses but are pages of Finance now:
  // the trail says so, and leads to the first page this person may open.
  const section = financePageAt(pathname)
  const financeHome = loaded ? financePagesFor(can)[0] : undefined
  if (section && section.key !== 'overview' && financeHome) {
    urlCrumbs.unshift({ label: t('crumb.finance'), href: financeHome.href })
  }
  const breadcrumbs = [...urlCrumbs, ...extraCrumbs.map((c) => ({ label: c.label, href: c.href ?? '' }))]

  return (
    // Chrome color (top bar). bg-nav-bg / border-nav-border / text-nav-text
    // default to the same tokens as the rest of the theme (see globals.css)
    // but can be overridden per theme in Branding settings -> Theme colors.
    // Hover/active tints use nav-text at low opacity rather than a hardcoded
    // white so they still read correctly if nav-bg ends up light-colored.
    <header className="sticky top-0 z-20 flex h-11 items-center justify-between gap-2 border-b border-nav-border bg-nav-bg px-2 md:px-4">
      {/* Phone only: the menu button. 44 px square, the size a thumb needs. */}
      {onMenuOpen && (
        <button
          type="button"
          onClick={onMenuOpen}
          aria-label={t('nav.openMenu')}
          data-testid="open-menu"
          className="-ml-1 flex h-11 w-11 shrink-0 items-center justify-center rounded-md text-nav-text/80 hover:text-nav-text md:hidden"
        >
          <Menu className="h-5 w-5" />
        </button>
      )}

      {/* Breadcrumbs. On a phone only the page's own name: the trail does not
          fit, and the menu is one tap away. */}
      <nav className="flex min-w-0 flex-1 items-center gap-1 text-[13px]">
        {breadcrumbs.map((crumb, index) => {
          const isLast = index === breadcrumbs.length - 1
          return (
            <React.Fragment key={`${crumb.href}-${index}`}>
              {index > 0 && (
                <ChevronRight className="h-3 w-3 shrink-0 text-nav-text/40 max-md:hidden" />
              )}
              {isLast ? (
                <span className="truncate font-medium text-nav-text">{crumb.label}</span>
              ) : crumb.href ? (
                <Link
                  href={crumb.href}
                  className="text-nav-text/75 hover:text-nav-text transition-colors max-md:hidden"
                >
                  {crumb.label}
                </Link>
              ) : (
                <span className="text-nav-text/75 max-md:hidden">{crumb.label}</span>
              )}
            </React.Fragment>
          )
        })}
      </nav>

      {/* Right side actions */}
      <div className="flex shrink-0 items-center gap-1.5">
        {/* Which company this app is acting in. Renders nothing at all when
            there is only one, which is most installations. */}
        <CompanySwitcher />

        {/* Hide amounts, for showing this screen to somebody. One tap, and
            the icon says which way it stands. */}
        <button
          type="button"
          onClick={() => setHideAmounts(!hideAmounts)}
          aria-label={t('header.hideAmounts')}
          aria-pressed={hideAmounts}
          title={t(hideAmounts ? 'header.amountsHidden' : 'header.hideAmounts')}
          data-testid="hide-amounts"
          className={`flex h-7 w-7 items-center justify-center rounded-md transition-colors max-md:h-9 max-md:w-9 ${
            hideAmounts ? 'bg-accent text-accent-foreground' : 'text-nav-text/75 hover:text-nav-text'
          }`}
        >
          {hideAmounts ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>

        {/* Search trigger */}
        <button
          onClick={onSearchOpen}
          aria-label={t('header.search')}
          className="flex items-center justify-center gap-1.5 rounded-md border border-nav-border bg-nav-text/5 px-2.5 py-1 text-xs text-nav-text/75 hover:border-nav-text/50 hover:text-nav-text transition-colors max-md:h-9 max-md:w-9 max-md:px-0"
        >
          <Search className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{t('header.search')}</span>
          <kbd className="hidden sm:inline-flex items-center gap-0.5 rounded border border-nav-border bg-nav-text/10 px-1 py-0.5 font-mono text-[10px] text-nav-text/75">
            <span>⌘</span>K
          </kbd>
        </button>

        {/* Notifications: beside Search, a small popup (UI-1). */}
        <NotificationBell />

        {/* R2: Profile, My crew profile, My schedule. */}
        <UserMenu />

      </div>
    </header>
  )
}
