'use client'

import * as React from 'react'
import Link from 'next/link'
import { SETTINGS_TAB_BAR, settingsTab } from '@/components/settings/settings-page'
import { usePermissions } from '@/hooks/use-permissions'
import { SETTINGS_GROUPS, type SettingsGroupId } from '@/lib/settings-groups'
import { useT } from '@/components/shared/i18n-provider'

/**
 * The tab bar of a settings group (Company · Bank accounts, Accounting · Tax).
 *
 * Plain links: every tab is a page of its own, so the address, the back
 * button and a bookmark all keep working. Only tabs the person may use are
 * listed, so there is never a tab that leads to a refusal.
 */
export function SettingsGroupTabs({
  group,
  current,
}: {
  group: SettingsGroupId
  /** The href of the tab being shown. */
  current: string
}) {
  const t = useT()
  const { can } = usePermissions()
  const tabs = SETTINGS_GROUPS[group].tabs.filter((tab) => can(tab.permission))

  return (
    <nav
      aria-label={t(SETTINGS_GROUPS[group].title)}
      data-testid="settings-group-tabs"
      className={SETTINGS_TAB_BAR}
    >
      {tabs.map((tab) => {
        const active = tab.href === current
        return (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={active ? 'page' : undefined}
            className={settingsTab(active)}
          >
            {t(tab.label)}
          </Link>
        )
      })}
    </nav>
  )
}
