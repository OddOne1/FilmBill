'use client'

import * as React from 'react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import {
  Bell,
  Brush,
  Building2,
  Calculator,
  FileText,
  Hash,
  LayoutTemplate,
  Palette,
  ScrollText,
  Shield,
  User,
  Users,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/auth-store'
import { usePermissions } from '@/hooks/use-permissions'
import { SETTINGS_GROUPS, type SettingsGroupId } from '@/lib/settings-groups'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

interface SettingsNavItem {
  href: string
  /** Catalogue key of the entry's name (messages/en.json). */
  label: MessageKey
  icon: React.ElementType
  /** Gated on the INSTALLATION role (User.role === superadmin): branding,
   *  design, user administration. Nothing to do with companies. */
  adminOnly?: boolean
  /** Highlight only on an exact path match.
   *
   *  For a parent path whose children are siblings in the same list:
   *  /settings/company is the General screen AND the prefix of every other
   *  company entry, so without this it stays highlighted on all of them. */
  exact?: boolean
  /** Gated on a COMPANY permission in the company currently active.
   *
   *  The two are separate on purpose and must stay so — an installation
   *  administrator is not automatically anything inside a company, and a
   *  company owner is not automatically anything on the installation. See
   *  apps/api/services/permissions.py. */
  permission?: string
  /** Seen by an installation administrator, OR by a member holding this
   *  company permission. Admin uses it: the company's two-factor rules live
   *  under Admin → Security and a company owner who is not an installation
   *  administrator must still reach them. */
  adminOr?: string
  /** One entry for several pages: the entry shows when any of the group's
   *  tabs is allowed, links to the first of those, and stays highlighted on
   *  every tab of the group. See lib/settings-groups.ts. */
  group?: SettingsGroupId
}

/**
 * Grouped rather than flat, so a divider belongs to a group instead of
 * sitting at a fixed index. Branding/Design/Admin are all admin-gated — an
 * index-counted separator would leave a stray line whenever the item beside
 * it is hidden. A group renders no divider when it has no visible items.
 *
 * This order is final from day one, Design included (a placeholder until
 * D1 built the sheet designer, SCOPE §7). A navigation that reshuffles
 * once the real page lands teaches people the wrong muscle memory and
 * invalidates every screenshot and instruction written before it.
 */
const settingsNavGroups: SettingsNavItem[][] = [
  [
    { href: '/settings/profile', label: 'settings.nav.profile', icon: User },
    { href: '/settings/appearance', label: 'settings.nav.appearance', icon: Palette },
    { href: '/settings/notifications', label: 'settings.nav.notifications', icon: Bell },
  ],
  [
    { href: '/settings/branding', label: 'settings.nav.branding', icon: Brush, adminOnly: true },
    // D1: the company's document designs, so a COMPANY permission —
    // everybody but the tax advisor sees them, owners, admins and producers
    // change them (`design.edit`, checked on the page). Branding beside it
    // stays the installation's.
    { href: '/settings/design', label: 'settings.nav.design', icon: LayoutTemplate, permission: 'design.view' },
  ],
  // ── The active company ────────────────────────────────────────────────
  //
  // One group, in the order someone actually fills it in: who we are, where
  // we are paid, how we are booked, who must have 2FA, who is in. Each entry
  // is gated on the permission its own endpoints enforce, so a member who
  // cannot edit settings sees only the entries they can use rather than a
  // list of 404s.
  //
  // Company and Accounting & tax are one entry each with tabs inside
  // (lib/settings-groups.ts); Security moved into Admin.
  [
    { href: '/settings/company', label: 'settings.nav.company', icon: Building2, group: 'company' },
    {
      href: '/settings/company/accounting',
      label: 'settings.nav.accountingTax',
      icon: Calculator,
      group: 'accounting-tax',
    },
    {
      href: '/settings/company/number-series',
      label: 'settings.nav.numberSeries',
      icon: Hash,
      // `number_series.manage`, not `company.settings.edit`: re-pointing a
      // number series is a structural act — rule 5's gap-free promise is what
      // is at stake — and the endpoints enforce the narrower key.
      permission: 'number_series.manage',
    },
    {
      href: '/settings/company/document-texts',
      label: 'settings.nav.documentTexts',
      icon: FileText,
      // Q1: the intro and closing text of a new quote. `quotes.edit`, the
      // key its endpoints enforce.
      permission: 'quotes.edit',
    },
    {
      href: '/settings/company/members',
      // R2: the members page is the Team page — logins, roles, and who
      // also works as crew.
      label: 'settings.nav.team',
      icon: Users,
      permission: 'company.members.manage',
    },
    {
      href: '/settings/company/audit-log',
      label: 'settings.nav.auditLog',
      icon: ScrollText,
      // Owner, Admin and the tax advisor (Mathias, 2026-10-20). The advisor
      // holds `audit.view` and `company.view` and nothing else here, so this
      // is the only company entry they see besides the archive.
      permission: 'audit.view',
    },
  ],
  [
    {
      href: '/settings/admin',
      label: 'settings.nav.admin',
      icon: Shield,
      adminOr: 'company.settings.edit',
    },
  ],
]

export default function SettingsLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const t = useT()
  const pathname = usePathname()
  const { user, isSuperAdmin } = useAuthStore()
  const { can, loaded: companiesLoaded } = usePermissions()

  // Filter first, then drop empty groups, so the dividers below can be a
  // simple "every group after the first" rule.
  const visibleGroups = settingsNavGroups
    .map((group) =>
      group.filter((item) => {
        if (item.adminOnly && !isSuperAdmin) return false
        if (
          item.adminOr &&
          !(isSuperAdmin || (companiesLoaded && can(item.adminOr)))
        ) {
          return false
        }
        if (item.group) {
          return (
            companiesLoaded &&
            SETTINGS_GROUPS[item.group].tabs.some((t) => can(t.permission))
          )
        }
        // Hidden until the company list has answered rather than shown and
        // then withdrawn — same reasoning as the main sidebar's Archive
        // entry.
        if (item.permission && !(companiesLoaded && can(item.permission))) {
          return false
        }
        return true
      }),
    )
    .filter((group) => group.length > 0)

  return (
    <div className="flex h-full">
      {/* Settings Sidebar */}
      <aside className="w-56 border-r border-border bg-bg-secondary shrink-0">
        <div className="p-4 border-b border-border">
          <h2 className="text-sm font-semibold text-text-primary">{t('settings.title')}</h2>
          <p className="text-xs text-text-tertiary mt-0.5">
            {user?.name ?? t('nav.user')}
          </p>
        </div>

        <nav className="p-2">
          {visibleGroups.map((group, index) => (
            <div
              key={group[0].href}
              data-testid="settings-nav-group"
              className={cn(
                'space-y-0.5',
                // The divider is the previous group's bottom border, so it
                // only ever exists between two groups that are both showing.
                index > 0 && 'mt-2 border-t border-border pt-2',
              )}
            >
              {group.map((item) => {
                const groupTabs = item.group
                  ? SETTINGS_GROUPS[item.group].tabs
                  : null
                const href =
                  groupTabs?.find((t) => can(t.permission))?.href ?? item.href
                // `/settings/company` is the prefix of every company page, so
                // a tab of a group counts only on its own address (and below).
                const isActive = groupTabs
                  ? groupTabs.some((t) =>
                      t.href === '/settings/company'
                        ? pathname === t.href
                        : pathname === t.href ||
                          pathname?.startsWith(t.href + '/'),
                    )
                  : item.exact
                    ? pathname === item.href
                    : pathname === item.href ||
                      pathname?.startsWith(item.href + '/')
                const Icon = item.icon

                return (
                  <Link
                    key={item.href}
                    href={href}
                    className={cn(
                      'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors',
                      isActive
                        ? 'bg-bg-hover text-text-primary font-medium'
                        : 'text-text-secondary hover:bg-bg-hover/70 hover:text-text-primary',
                    )}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{t(item.label)}</span>
                  </Link>
                )
              })}
            </div>
          ))}
        </nav>
      </aside>

      {/* Settings Content */}
      <main className="flex-1 overflow-y-auto">
        {children}
      </main>
    </div>
  )
}
