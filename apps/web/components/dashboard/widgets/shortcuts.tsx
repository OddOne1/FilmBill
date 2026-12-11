'use client'

import * as React from 'react'
import Link from 'next/link'
import { Bell, Brush, Clapperboard, FileText, Receipt, Settings, Users } from 'lucide-react'
import { usePermissions } from '@/hooks/use-permissions'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

interface Shortcut {
  href: string
  label: MessageKey
  description: MessageKey
  icon: React.ElementType
  /** Shown only to people who hold it. Presentation only; the page behind the
   *  link checks it again on the server. */
  permission?: string
}

/** The three shortcuts the dashboard always had, then the main areas. */
const SHORTCUTS: Shortcut[] = [
  { href: '/projects', label: 'nav.projects', description: 'dashboard.shortcutProjectsText', icon: Clapperboard, permission: 'projects.view' },
  { href: '/quotes', label: 'nav.quotes', description: 'dashboard.shortcutQuotesText', icon: FileText, permission: 'quotes.view' },
  { href: '/invoices', label: 'nav.invoices', description: 'dashboard.shortcutInvoicesText', icon: Receipt, permission: 'invoices.view' },
  { href: '/contacts', label: 'nav.contacts', description: 'dashboard.shortcutContactsText', icon: Users, permission: 'parties.view' },
  { href: '/notifications', label: 'dashboard.shortcutNotifications', description: 'dashboard.shortcutNotificationsText', icon: Bell },
  { href: '/settings/profile', label: 'dashboard.shortcutProfile', description: 'dashboard.shortcutProfileText', icon: Settings },
  { href: '/settings/branding', label: 'dashboard.shortcutBranding', description: 'dashboard.shortcutBrandingText', icon: Brush },
]

export function ShortcutsWidget() {
  const t = useT()
  const { can, loaded } = usePermissions()
  const shown = SHORTCUTS.filter((s) => !s.permission || (loaded && can(s.permission)))
  return (
    <ul className="grid gap-2">
      {shown.map((item) => {
        const Icon = item.icon
        return (
          <li key={item.href}>
            <Link
              href={item.href}
              className="group flex items-start gap-3 rounded-lg border border-border bg-bg-primary p-3 hover:border-border-focus hover:bg-bg-tertiary transition-colors"
            >
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent-muted text-accent">
                <Icon className="h-4 w-4" />
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-medium text-text-primary group-hover:text-accent transition-colors">
                  {t(item.label)}
                </span>
                <span className="block text-xs text-text-tertiary mt-0.5">{t(item.description)}</span>
              </span>
            </Link>
          </li>
        )
      })}
    </ul>
  )
}
