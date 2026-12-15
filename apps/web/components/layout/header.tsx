'use client'

import * as React from 'react'
import { usePathname } from 'next/navigation'
import { Search, ChevronRight } from 'lucide-react'
import Link from 'next/link'
import { useBreadcrumbStore } from '@/stores/breadcrumb-store'
import { CompanySwitcher } from './company-switcher'
import { NotificationBell } from './notification-popover'
import { UserMenu } from './user-menu'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

interface HeaderProps {
  onSearchOpen: () => void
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
  finance: 'crumb.finance',
  'credit-notes': 'crumb.creditNotes',
  catalog: 'crumb.catalog',
  contacts: 'crumb.contacts',
  archive: 'crumb.archive',
  profile: 'crumb.profile',
  appearance: 'crumb.appearance',
  branding: 'crumb.branding',
  design: 'crumb.design',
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

export function Header({ onSearchOpen }: HeaderProps) {
  const t = useT()
  const pathname = usePathname()
  const { labels, extraCrumbs } = useBreadcrumbStore()
  const urlCrumbs = buildBreadcrumbs(pathname, labels, t)
  const breadcrumbs = [...urlCrumbs, ...extraCrumbs.map((c) => ({ label: c.label, href: c.href ?? '' }))]

  return (
    // Chrome color (top bar). bg-nav-bg / border-nav-border / text-nav-text
    // default to the same tokens as the rest of the theme (see globals.css)
    // but can be overridden per theme in Branding settings -> Theme colors.
    // Hover/active tints use nav-text at low opacity rather than a hardcoded
    // white so they still read correctly if nav-bg ends up light-colored.
    <header className="sticky top-0 z-20 flex h-11 items-center justify-between border-b border-nav-border bg-nav-bg px-4">
      {/* Breadcrumbs */}
      <nav className="flex items-center gap-1 text-[13px]">
        {breadcrumbs.map((crumb, index) => {
          const isLast = index === breadcrumbs.length - 1
          return (
            <React.Fragment key={`${crumb.href}-${index}`}>
              {index > 0 && (
                <ChevronRight className="h-3 w-3 text-nav-text/40" />
              )}
              {isLast ? (
                <span className="font-medium text-nav-text">{crumb.label}</span>
              ) : crumb.href ? (
                <Link
                  href={crumb.href}
                  className="text-nav-text/70 hover:text-nav-text transition-colors"
                >
                  {crumb.label}
                </Link>
              ) : (
                <span className="text-nav-text/70">{crumb.label}</span>
              )}
            </React.Fragment>
          )
        })}
      </nav>

      {/* Right side actions */}
      <div className="flex items-center gap-1.5">
        {/* Which company this app is acting in. Renders nothing at all when
            there is only one, which is most installations. */}
        <CompanySwitcher />

        {/* Search trigger */}
        <button
          onClick={onSearchOpen}
          className="flex items-center gap-1.5 rounded-md border border-nav-border bg-nav-text/5 px-2.5 py-1 text-xs text-nav-text/70 hover:border-nav-text/50 hover:text-nav-text transition-colors"
        >
          <Search className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{t('header.search')}</span>
          <kbd className="hidden sm:inline-flex items-center gap-0.5 rounded border border-nav-border bg-nav-text/10 px-1 py-0.5 font-mono text-[10px] text-nav-text/70">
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
